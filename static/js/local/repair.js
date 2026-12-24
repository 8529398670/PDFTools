// Repair, in the browser: app/actions/repair.py. See there for what is put
// right before qpdf, which does the rest.
const LocalRepair = {
  HEADER_WITHIN: 64 * 1024,
  HEADER: "%PDF-1.7\n",
  OBJECT_HEAD: 4096,
  PIECE: 4 * 1024 * 1024,

  // Calls visit( bytes , at ) for each piece of a file, each overlapping the
  // one before it by overlap bytes.
  pieces( qpdf , path , overlap , visit ) {
    const FS = qpdf.module.FS;
    const size = LocalPages.size( qpdf , path );
    const stream = FS.open( path , "r" );
    const buffer = new Uint8Array( this.PIECE + overlap );
    try {
      for ( let at = 0 ; at < size ; at += this.PIECE ) {
        let have = 0;
        let read;
        while ( have < buffer.length && ( read = FS.read( stream , buffer , have , buffer.length - have , at + have ) ) > 0 ) have += read;
        visit( buffer.subarray( 0 , have ) , at );
      }
    } finally {
      FS.close( stream );
    }
  },

  // Where the header is: 0, further in, or -1.
  headerAt( qpdf , source ) {
    const FS = qpdf.module.FS;
    const head = new Uint8Array( this.HEADER_WITHIN );
    const stream = FS.open( source , "r" );
    let have = 0;
    try {
      let read;
      while ( have < head.length && ( read = FS.read( stream , head , have , head.length - have , have ) ) > 0 ) have += read;
    } finally {
      FS.close( stream );
    }
    return new TextDecoder( "latin1" ).decode( head.subarray( 0 , have ) ).indexOf( "%PDF-" );
  },

  // A copy of source at target from its header on, or with one put first.
  async copy( qpdf , source , target , headerAt ) {
    await qpdf.prepare( target );
    const FS = qpdf.module.FS;
    const output = FS.open( target , "w" );
    try {
      if ( headerAt < 0 ) {
        const header = new TextEncoder().encode( this.HEADER );
        FS.write( output , header , 0 , header.length );
      }
      this.pieces( qpdf , source , 0 , ( bytes , at ) => {
        const from = Math.max( 0 , headerAt - at );
        if ( from < bytes.length ) FS.write( output , bytes , from , bytes.length - from );
      } );
    } finally {
      FS.close( output );
    }
  },

  findObjects( qpdf , path ) {
    let catalog = "";
    let highest = 0;
    const pages = new Set();
    this.pieces( qpdf , path , this.OBJECT_HEAD + 32 , ( bytes ) => {
      const text = new TextDecoder( "latin1" ).decode( bytes );
      for ( const match of text.matchAll( /(?<!\d)(\d{1,10})[ \t\r\n\f\v]+(\d{1,5})[ \t\r\n\f\v]+obj\b/g ) ) {
        // Past this piece: the next one has it whole.
        if ( match.index >= this.PIECE ) break;
        highest = Math.max( highest , Number( match[ 1 ] ) );
        const from = match.index + match[ 0 ].length;
        const head = text.slice( from , from + this.OBJECT_HEAD );
        const end = head.indexOf( "endobj" );
        const kind = /\/Type[ \t\r\n\f\v]*\/(Catalog|Page)(?![A-Za-z])/.exec( end < 0 ? head : head.slice( 0 , end ) );
        if ( !kind ) continue;
        const reference = Number( match[ 1 ] ) + " " + Number( match[ 2 ] ) + " R";
        if ( kind[ 1 ] === "Catalog" ) catalog = reference;
        else pages.add( reference );
      }
    } );
    return { catalog , pages: Array.from( pages ) , highest };
  },

  addTrailer( qpdf , path , useCatalog ) {
    let { catalog , pages , highest } = this.findObjects( qpdf , path );
    let added = "\n";
    if ( !useCatalog || !catalog ) {
      if ( !pages.length ) return false;
      catalog = ( highest + 1 ) + " 0 R";
      added += ( highest + 1 ) + " 0 obj\n<< /Type /Catalog /Pages " + ( highest + 2 ) + " 0 R >>\nendobj\n"
        + ( highest + 2 ) + " 0 obj\n<< /Type /Pages /Count " + pages.length + " /Kids [ " + pages.join( " " ) + " ] >>\nendobj\n";
      highest += 2;
    }
    added += "trailer\n<< /Size " + ( highest + 1 ) + " /Root " + catalog + " >>\nstartxref\n0\n%%EOF\n";
    const FS = qpdf.module.FS;
    const bytes = new TextEncoder().encode( added );
    const size = LocalPages.size( qpdf , path );
    const output = FS.open( path , "r+" );
    try {
      FS.write( output , bytes , 0 , bytes.length , size );
    } finally {
      FS.close( output );
    }
    return true;
  },

  // { pages , warned }, or null when there is no document to be read.
  async rewrite( qpdf , source , target ) {
    await qpdf.prepare( target );
    const answer = qpdf.run( [ source , "--object-streams=generate" , target ] );
    if ( answer.code !== 0 && answer.code !== 3 ) {
      if ( LocalSplit.unreadable( answer ).message === "password" ) throw new Error( "password" );
      return null;
    }
    const counted = qpdf.run( [ "--show-npages" , target ] );
    const pages = counted.code === 0 || counted.code === 3 ? Number( counted.out.trim() ) : 0;
    return pages ? { pages , warned: answer.code === 3 } : null;
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    hooks.progress( 0 , "" );
    const target = work + "/" + ( hooks.prefix || "" ) + "repaired.pdf";
    const copy = work + "/" + ( hooks.prefix || "" ) + "copy.pdf";
    const headerAt = this.headerAt( qpdf , source );
    let damaged = headerAt !== 0;
    let done;
    try {
      if ( damaged ) await this.copy( qpdf , source , copy , headerAt );
      done = await this.rewrite( qpdf , damaged ? copy : source , target );
      for ( const useCatalog of [ true , false ] ) {
        if ( done ) break;
        damaged = true;
        hooks.progress( 0.5 , "" );
        await this.copy( qpdf , source , copy , headerAt );
        if ( this.addTrailer( qpdf , copy , useCatalog ) ) done = await this.rewrite( qpdf , copy , target );
      }
    } finally {
      qpdf.remove( copy );
    }
    if ( !done ) throw new Error( "cannot_repair" );
    const name = LocalPages.stem( sourceName ) + " - repaired.pdf";
    await hooks.output( name , target , { pages: done.pages , first_page: 1 , last_page: done.pages , title: "" } );
    hooks.progress( 1 , name );
    return { pages: done.pages , damaged: damaged || done.warned };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalRepair };
