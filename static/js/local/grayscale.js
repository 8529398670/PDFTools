// Grayscale, in the browser: app/actions/grayscale.py on qpdf's JSON
// (wm_core.js). See there for what is converted and what is covered instead.
//
// Pictures are the heavy part, so they are read a batch at a time, decoded by
// qpdf into files, and each is packed again before the next is touched.
const LocalGrayscale = {
  JPEG_QUALITY: 85,
  MAX_DEPTH: 12,
  // How many decoded bytes one batch of pictures may come to.
  BATCH_BYTES: 64 * 1024 * 1024,
  PARTS: { rgb: 3 , cmyk: 4 , lab: 3 },
  DIRECT: { rg: [ "g" , "rgb" ] , RG: [ "G" , "rgb" ] , k: [ "g" , "cmyk" ] , K: [ "G" , "cmyk" ] },
  SPACES: { "/DeviceGray": "gray" , "/G": "gray" , "/CalGray": "gray" , "/DeviceRGB": "rgb" , "/RGB": "rgb" , "/CalRGB": "rgb" ,
    "/DeviceCMYK": "cmyk" , "/CMYK": "cmyk" , "/Lab": "lab" , "/Pattern": "pattern" },
  COVER: "/PTGrey",
  // PDFDocEncoding where it is not Latin-1, for a string's own bytes.
  PDFDOC: ( () => {
    const table = {};
    Array.from( "\u02d8\u02c7\u02c6\u02d9\u02dd\u02db\u02da\u02dc" ).forEach( ( char , i ) => { table[ char ] = 0x18 + i; } );
    Array.from( "\u2022\u2020\u2021\u2026\u2014\u2013\u0192\u2044\u2039\u203a\u2212\u2030\u201e\u201c\u201d\u2018\u2019\u201a\u2122\ufb01\ufb02\u0141\u0152\u0160\u0178\u017d\u0131\u0142\u0153\u0161\u017e" )
      .forEach( ( char , i ) => { table[ char ] = 0x80 + i; } );
    table[ "\u20ac" ] = 0xa0;
    return table;
  } )(),

  luma( kind , values ) {
    if ( kind === "lab" ) return Math.max( 0 , Math.min( 1 , values[ 0 ] / 100 ) );
    let level = 0.299 * values[ 0 ] + 0.587 * values[ 1 ] + 0.114 * values[ 2 ];
    if ( kind === "cmyk" ) level = 1 - Math.min( 1 , level + values[ 3 ] );
    return Number( Math.max( 0 , Math.min( 1 , level ) ).toFixed( 4 ) );
  },

  kindOf( pdf , space , resources ) {
    space = pdf.resolve( space );
    if ( typeof space === "string" ) {
      const named = resources ? pdf.get( pdf.get( resources , "/ColorSpace" ) , space ) : null;
      return named !== null ? this.kindOf( pdf , named ) : this.SPACES[ space ] || "other";
    }
    if ( !Array.isArray( space ) || !space.length ) return "other";
    const family = pdf.resolve( space[ 0 ] );
    if ( family === "/ICCBased" ) return { 1: "gray" , 3: "rgb" , 4: "cmyk" }[ pdf.get( space[ 1 ] , "/N" ) ] || "other";
    if ( family === "/Separation" && [ "/Black" , "/None" ].includes( pdf.resolve( space[ 1 ] ) ) ) return "gray";
    if ( family === "/Pattern" ) return space.length < 2 || this.kindOf( pdf , space[ 1 ] ) === "gray" ? "pattern" : "other";
    return this.SPACES[ family ] || "other";
  },

  // The bytes of a string in qpdf's JSON.
  stringBytes( text ) {
    if ( text.startsWith( "b:" ) ) return WmPdf.hex( text.slice( 2 ) );
    const chars = text.slice( 2 );
    const bytes = Array.from( chars , ( char ) => this.PDFDOC[ char ] !== undefined ? this.PDFDOC[ char ] : char.codePointAt( 0 ) );
    if ( bytes.every( ( byte ) => byte < 256 ) ) return Uint8Array.from( bytes );
    // Text no byte encoding holds: UTF-16 with its mark.
    const out = [ 0xfe , 0xff ];
    for ( let i = 0 ; i < chars.length ; i++ ) out.push( chars.charCodeAt( i ) >> 8 , chars.charCodeAt( i ) & 255 );
    return Uint8Array.from( out );
  },

  // Eight-bit samples to grey ones, by the sums Pillow uses.
  greys( data , count , kind , inverted ) {
    const out = new Uint8Array( count );
    const parts = this.PARTS[ kind ];
    const flip = inverted ? 255 : 0;
    for ( let i = 0 , at = 0 ; i < count ; i++ , at += parts ) {
      const level = ( ( data[ at ] ^ flip ) * 19595 + ( data[ at + 1 ] ^ flip ) * 38470 + ( data[ at + 2 ] ^ flip ) * 7471 + 0x8000 ) >> 16;
      out[ i ] = kind === "rgb" ? level : 255 - Math.min( 255 , level + ( data[ at + 3 ] ^ flip ) );
    }
    return out;
  },

  // Everything the pages paint with that has to be read, but not the pictures.
  load( qpdf , source ) {
    return LocalWatermarks.load( qpdf , source , ( pdf ) => {
      const also = [];
      for ( const [ key , entry ] of Object.entries( pdf.objects ) ) {
        const dict = entry.stream ? entry.stream.dict : entry.value;
        if ( entry.stream && dict[ "/PatternType" ] === 1 ) also.push( key.slice( 4 ) );
        const space = entry.stream && dict[ "/Subtype" ] === "/Image" ? pdf.resolve( dict[ "/ColorSpace" ] ) : null;
        if ( Array.isArray( space ) && space.length === 4 && WmPdf.isRef( space[ 3 ] ) && pdf.isStream( space[ 3 ] ) ) also.push( space[ 3 ] );
      }
      return also;
    } );
  },

  // One conversion of one PDF. An answer's left says colour was left behind;
  // its images are the pictures painted, which may yet turn out to be ones
  // that cannot be converted.
  greyer( pdf ) {
    const self = this;
    const forms = new Map();
    const state = { changed: 0 , images: 0 , wanted: new Map() };

    function image( ref , resources ) {
      if ( state.wanted.has( ref ) ) return;
      state.wanted.set( ref , self.plan( pdf , ref , resources ) );
    }

    function form( ref , resources , depth ) {
      if ( depth >= self.MAX_DEPTH ) return { left: true , images: new Set() };
      if ( forms.has( ref ) ) return forms.get( ref );
      forms.set( ref , { left: false , images: new Set() } );
      let answer = { left: true , images: new Set() };
      const data = pdf.data( ref );
      if ( data !== null ) {
        const own = pdf.get( ref , "/Resources" );
        answer = content( data , own === null ? resources : own , depth + 1 );
        if ( answer.data ) {
          pdf.setData( ref , answer.data );
          state.changed += 1;
        }
      }
      forms.set( ref , { left: answer.left , images: answer.images } );
      return forms.get( ref );
    }

    function content( data , resources , depth ) {
      const instructions = WmContent.parse( data );
      const images = new Set();
      const stack = [];
      let changed = false;
      let left = false;
      let fill = "gray";
      let stroke = "gray";
      const numbers = ( operands ) => operands.every( ( one ) => one.k === "n" ) ? operands.map( ( one ) => one.v ) : null;
      const inside = ( ref ) => {
        const answer = form( ref , resources , depth );
        answer.images.forEach( ( one ) => images.add( one ) );
        left = left || answer.left;
      };
      const out = instructions.map( ( instruction ) => {
        const { op , operands } = instruction;
        const low = op === op.toLowerCase();
        const grey = ( value , name ) => {
          changed = true;
          return WmContent.make( name , [ { k: "n" , v: value } ] );
        };
        if ( op === "q" ) stack.push( [ fill , stroke ] );
        else if ( op === "Q" ) { if ( stack.length ) [ fill , stroke ] = stack.pop(); }
        else if ( self.DIRECT[ op ] ) {
          const [ name , kind ] = self.DIRECT[ op ];
          if ( low ) fill = "gray"; else stroke = "gray";
          const values = numbers( operands );
          if ( values && values.length === self.PARTS[ kind ] ) return grey( self.luma( kind , values ) , name );
        } else if ( op === "g" ) fill = "gray";
        else if ( op === "G" ) stroke = "gray";
        else if ( ( op === "cs" || op === "CS" ) && operands.length ) {
          const kind = self.kindOf( pdf , String( operands[ 0 ].v ) , resources );
          left = left || kind === "other";
          if ( low ) fill = kind; else stroke = kind;
          if ( self.PARTS[ kind ] ) {
            changed = true;
            return WmContent.make( op , [ { k: "name" , v: "/DeviceGray" } ] );
          }
        } else if ( [ "sc" , "scn" , "SC" , "SCN" ].includes( op ) ) {
          const kind = low ? fill : stroke;
          const values = numbers( operands );
          const last = operands[ operands.length - 1 ];
          if ( self.PARTS[ kind ] && values && values.length === self.PARTS[ kind ] ) return grey( self.luma( kind , values ) , op );
          if ( last && last.k === "name" ) {
            const ref = pdf.raw( pdf.get( resources , "/Pattern" ) , last.v );
            if ( pdf.isStream( ref ) ) inside( ref );
            else left = left || self.kindOf( pdf , pdf.get( pdf.get( ref , "/Shading" ) , "/ColorSpace" ) , resources ) !== "gray";
          }
        } else if ( op === "sh" && operands.length ) {
          const shading = pdf.get( pdf.get( resources , "/Shading" ) , String( operands[ 0 ].v ) );
          left = left || self.kindOf( pdf , pdf.get( shading , "/ColorSpace" ) , resources ) !== "gray";
        } else if ( op === "Do" && operands.length ) {
          const ref = pdf.raw( pdf.get( resources , "/XObject" ) , String( operands[ 0 ].v ) );
          if ( pdf.isStream( ref ) ) {
            if ( pdf.get( ref , "/Subtype" ) === "/Image" ) {
              image( ref , resources );
              images.add( ref );
            } else inside( ref );
          }
        } else if ( op === "INLINE IMAGE" ) {
          left = left || self.inlineColour( pdf , data.subarray( instruction.start , instruction.end ) , resources );
        }
        return instruction;
      } );
      return { data: changed ? WmContent.unparse( out , data ) : null , left , images };
    }

    return { state , form , content };
  },

  // Whether an inline image (its bytes, from BI) has colour in it.
  inlineColour( pdf , bytes , resources ) {
    const head = new TextDecoder( "latin1" ).decode( bytes.subarray( 0 , 4096 ) ).split( /[ \t\r\n]ID[ \t\r\n]/ )[ 0 ];
    if ( /\/(IM|ImageMask)\s+true/.test( head ) ) return false;
    const space = /\/(?:CS|ColorSpace)\s*(\/[^\s/\[\]<>()]+|\[)/.exec( head );
    if ( !space ) return false;
    return space[ 1 ] === "[" || this.kindOf( pdf , space[ 1 ] , resources ) !== "gray";
  },

  // What to do with a picture: "keep" it, "palette" (only its table changes),
  // "left" (it cannot be converted), or { how to read its samples }.
  plan( pdf , ref , resources ) {
    const get = ( key ) => pdf.get( ref , key );
    if ( get( "/ImageMask" ) ) return "keep";
    let space = get( "/ColorSpace" );
    if ( typeof space === "string" ) space = pdf.get( pdf.get( resources , "/ColorSpace" ) , space ) || space;
    if ( Array.isArray( space ) && space.length === 4 && [ "/Indexed" , "/I" ].includes( pdf.resolve( space[ 0 ] ) ) ) {
      const kind = this.kindOf( pdf , space[ 1 ] , resources );
      if ( kind === "gray" ) return "keep";
      return kind === "rgb" || kind === "cmyk" ? { palette: space , kind } : "left";
    }
    const kind = space === null ? "other" : this.kindOf( pdf , space );
    if ( kind === "gray" ) return "keep";
    if ( ( kind !== "rgb" && kind !== "cmyk" ) || get( "/BitsPerComponent" ) !== 8 || Array.isArray( get( "/Mask" ) ) ) return "left";
    const parts = this.PARTS[ kind ];
    let inverted = false;
    const decode = get( "/Decode" );
    if ( Array.isArray( decode ) ) {
      const wanted = decode.map( ( one ) => pdf.resolve( one ) ).join( " " );
      inverted = wanted === Array( parts ).fill( "1 0" ).join( " " );
      if ( !inverted && wanted !== Array( parts ).fill( "0 1" ).join( " " ) ) return "left";
    }
    const filters = get( "/Filter" );
    const last = Array.isArray( filters ) ? pdf.resolve( filters[ filters.length - 1 ] ) : filters;
    if ( last === "/JPXDecode" ) return "left";
    return { kind , inverted , jpeg: last === "/DCTDecode" , width: get( "/Width" ) , height: get( "/Height" ) };
  },

  // The pictures planned, converted; answers the ones that would not be.
  async pictures( qpdf , source , pdf , state , progress ) {
    const FS = qpdf.module.FS;
    const failed = new Set();
    const heavy = [];
    for ( const [ ref , plan ] of state.wanted ) {
      if ( plan === "left" ) failed.add( ref );
      else if ( plan.palette ) {
        const table = plan.palette[ 3 ];
        const bytes = WmPdf.isRef( table ) && pdf.isStream( table ) ? pdf.data( table ) : this.stringBytes( pdf.resolve( table ) );
        if ( !bytes ) { failed.add( ref ); continue; }
        const greys = this.greys( bytes , Math.floor( bytes.length / this.PARTS[ plan.kind ] ) , plan.kind , false );
        pdf.resolve( ref )[ "/ColorSpace" ] = [ "/Indexed" , "/DeviceGray" , pdf.resolve( plan.palette[ 2 ] ) , "b:" + Array.from( greys , ( byte ) => byte.toString( 16 ).padStart( 2 , "0" ) ).join( "" ) ];
        pdf.touch( ref );
        state.changed += 1;
        state.images += 1;
      } else if ( plan.width ) heavy.push( ref );
    }
    const bytesOf = ( ref ) => { const plan = state.wanted.get( ref ); return plan.width * plan.height * this.PARTS[ plan.kind ]; };
    let done = 0;
    while ( done < heavy.length ) {
      const batch = [];
      let size = 0;
      while ( done + batch.length < heavy.length && batch.length < 200 && ( !batch.length || size + bytesOf( heavy[ done + batch.length ] ) <= this.BATCH_BYTES ) ) {
        const ref = heavy[ done + batch.length ];
        size += bytesOf( ref );
        batch.push( ref );
      }
      const read = qpdf.json( [ "--json=2" , "--json-key=qpdf" , "--json-stream-data=file" , "--json-stream-prefix=/tmp/grey" , "--decode-level=all" ,
        ...batch.map( ( ref ) => "--json-object=" + ref.replace( / R$/ , "" ).replace( " " , "," ) ) , source ] ).qpdf[ 1 ];
      for ( const ref of batch ) {
        const plan = state.wanted.get( ref );
        const entry = read[ "obj:" + ref ].stream;
        const data = FS.readFile( entry.datafile );
        qpdf.remove( entry.datafile );
        const count = plan.width * plan.height;
        if ( entry.dict[ "/Filter" ] != null || data.length < bytesOf( ref ) ) { failed.add( ref ); continue; }
        const greys = this.greys( data , count , plan.kind , plan.inverted );
        const packed = plan.jpeg ? GreyJpeg.encode( greys , plan.width , plan.height , this.JPEG_QUALITY ) : await LocalImages.pipe( greys , new CompressionStream( "deflate" ) );
        const file = "/tmp/grey-" + ref.replace( / /g , "-" );
        FS.writeFile( file , packed );
        pdf.setFile( ref , file );
        const dict = pdf.resolve( ref );
        [ "/DecodeParms" , "/Decode" , "/Intent" ].forEach( ( key ) => { delete dict[ key ]; } );
        dict[ "/Filter" ] = plan.jpeg ? "/DCTDecode" : "/FlateDecode";
        dict[ "/ColorSpace" ] = "/DeviceGray";
        state.changed += 1;
        state.images += 1;
      }
      done += batch.length;
      progress( done / heavy.length );
    }
    return failed;
  },

  comments( pdf , pageRef , greyer ) {
    const annots = pdf.get( pageRef , "/Annots" );
    for ( const one of Array.isArray( annots ) ? annots : [] ) {
      const annot = pdf.resolve( one );
      if ( !annot || typeof annot !== "object" ) continue;
      for ( const [ holder , keys ] of [ [ annot , [ "/C" , "/IC" ] ] , [ pdf.get( annot , "/MK" ) , [ "/BG" , "/BC" ] ] ] ) {
        for ( const key of keys ) {
          const colour = pdf.get( holder , key );
          const values = Array.isArray( colour ) ? colour.map( ( value ) => pdf.resolve( value ) ) : [];
          if ( ( values.length !== 3 && values.length !== 4 ) || !values.every( ( value ) => typeof value === "number" ) ) continue;
          holder[ key ] = [ this.luma( values.length === 3 ? "rgb" : "cmyk" , values ) ];
          pdf.touch( holder );
          greyer.state.changed += 1;
        }
      }
      const looks = pdf.get( annot , "/AP" );
      for ( const look of looks && typeof looks === "object" ? Object.values( looks ) : [] ) {
        const inside = pdf.isStream( look ) ? [ look ] : Object.values( pdf.resolve( look ) || {} );
        inside.filter( ( ref ) => pdf.isStream( ref ) ).forEach( ( ref ) => greyer.form( ref , null , 0 ) );
      }
    }
  },

  cover( pdf , pageRef ) {
    const page = pdf.resolve( pageRef );
    const resources = Object.assign( {} , pdf.get( page , "/Resources" ) || {} );
    resources[ "/ExtGState" ] = Object.assign( {} , pdf.get( resources , "/ExtGState" ) || {} , { [ this.COVER ]: { "/Type": "/ExtGState" , "/BM": "/Saturation" , "/ca": 1 , "/SMask": "/None" } } );
    page[ "/Resources" ] = resources;
    const box = pdf.inherited( pageRef , "/MediaBox" ).map( ( one ) => pdf.resolve( one ) );
    const [ x , y , w , h ] = [ Math.min( box[ 0 ] , box[ 2 ] ) , Math.min( box[ 1 ] , box[ 3 ] ) , Math.abs( box[ 2 ] - box[ 0 ] ) , Math.abs( box[ 3 ] - box[ 1 ] ) ].map( ( value ) => value.toFixed( 3 ) );
    const old = page[ "/Contents" ];
    const parts = old == null ? [] : Array.isArray( pdf.resolve( old ) ) ? pdf.resolve( old ) : [ old ];
    const encoder = new TextEncoder();
    page[ "/Contents" ] = [ pdf.setData( null , encoder.encode( "q\n" ) ) , ...parts ,
      pdf.setData( null , encoder.encode( "\nQ q " + this.COVER + " gs 1 g " + [ x , y , w , h ].join( " " ) + " re f Q" ) ) ];
    if ( page[ "/Group" ] == null ) page[ "/Group" ] = { "/Type": "/Group" , "/S": "/Transparency" , "/CS": "/DeviceRGB" };
    pdf.touch( pageRef );
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    hooks.progress( 0 , "" );
    const pdf = this.load( qpdf , source );
    const greyer = this.greyer( pdf );
    const state = greyer.state;
    const pageCount = pdf.pageRefs.length;
    const pages = pdf.pageRefs.map( ( pageRef , index ) => {
      const page = pdf.resolve( pageRef );
      let answer = { left: false , images: new Set() };
      if ( page[ "/Contents" ] != null ) {
        const data = WmDocument.prototype.pageData.call( { pdf } , index );
        answer = data === null ? { left: true , images: new Set() } : greyer.content( data , pdf.get( page , "/Resources" ) , 0 );
        if ( answer.data ) {
          page[ "/Contents" ] = pdf.setData( null , answer.data );
          pdf.touch( pageRef );
          state.changed += 1;
        }
      }
      this.comments( pdf , pageRef , greyer );
      hooks.progress( 0.3 * ( index + 1 ) / pageCount , "" );
      return answer;
    } );
    let covered = 0;
    const target = work + "/" + ( hooks.prefix || "" ) + "grey.pdf";
    try {
      const failed = await this.pictures( qpdf , source , pdf , state , ( share ) => hooks.progress( 0.3 + 0.6 * share , "" ) );
      pages.forEach( ( answer , index ) => {
        if ( !answer.left && !Array.from( answer.images ).some( ( ref ) => failed.has( ref ) ) ) return;
        this.cover( pdf , pdf.pageRefs[ index ] );
        state.changed += 1;
        covered += 1;
      } );
      if ( state.changed ) await qpdf.update( source , pdf.update() , target );
      else await LocalPages.copy( qpdf , source , target );
    } finally {
      pdf.files().forEach( ( file ) => qpdf.remove( file ) );
    }
    const name = LocalPages.stem( sourceName ) + " - grayscale.pdf";
    await hooks.output( name , target , { pages: pageCount , first_page: 1 , last_page: pageCount , title: "" } );
    hooks.progress( 1 , name );
    return { pages: pageCount , images: state.images , covered: covered };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalGrayscale };
